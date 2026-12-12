---
name: h3-cost-gate
description: "Validador pré-submit de prompt MiniMax H3 com gate de custo (FORJA #5."
origin: "FORJA #5 — newsletter semanal proposta 5 (hipótese US$1.97 auditada); contratos+preços extraídos de skills/prompt-h3/SKILL.md L49-50 e L60-68 (drift-gate em tests/)"
category: guardrail
mode: skill
metadata:
  version: 1.0.0
  date: 2026-09-29
  quarteto: R85 (SKILL.md + mecanica.py + gabarito.json + schema.gbnf)
  depends_on: skills/prompt-h3 (somente como FONTE citada por linha; leitura, não acoplamento em runtime)
---

> **PAUSADO PELO DONO (2026-10-21):** H3 local = OOM/swap-thrashing provado (aprendizados/2026-09-23-h3-local-nao-viavel-gaps-criticos.md — 3 tentativas, 0 outputs, ComfyUI trava 1h+). NÃO usar até o dono revogar. Alternativa provada: LTX 2.5 (preferência do dono).

# h3-cost-gate — gate de custo pré-submit para MiniMax H3

Fecha o GAP medido no hub: o H3 cobra por segundo gerado e NÃO regenera (prompt-h3
SKILL.md L63-65). Os 12 contratos existiam como checklist passivo; aqui eles viram
**bloqueio mecânico pré-submit**, com custo computado antes de qualquer crédito girar.

## Os 12 contratos (extraídos de prompt-h3/SKILL.md L49-50 — não inventados)

| # | id (sai em `contratos_falhos`) | rótulo na fonte | proxy mecânico (determinístico) |
|---|---|---|---|
| C01 | `C01_modo_arquivos` | Modo↔arquivos | modo↔contagem (T2VA=0, I2VA/L2VA=1 img, FL2VA=2, REF2VA≥1); limites ≤9 img/≤3 clipes/≤3 áudios/≤12 (L60-62); `<Picture N>`≤imgs, `<Subject N>`≤imgs+clipes |
| C02 | `C02_duracao_exata` | duração exata | 0 < duracao ≤ 15 s (limite do hub, L60-61) |
| C03 | `C03_shot1_sem_timestamp_cortes_crescentes` | Shot 1 sem timestamp + cortes crescentes | `[Shot 1]` existe, é o primeiro, sem timestamp no segmento; Shots ≥2 têm timestamp, estritamente crescentes |
| C04 | `C04_acoes_cabem_no_tempo` | ações cabem no tempo | todo timestamp ≤ duracao (proxy documentado; densidade semântica segue com o prompt-h3) |
| C05 | `C05_consistencia_identidade` | consistência (identidade/roupa/cenário) | todo `<Subject N>` citado está definido em `subject_definitions:` (proxy) |
| C06 | `C06_falas_em_d` | falas em `<d>` | `<d>`/`</d>` balanceados; verbo de fala sem `<d>` falha; span exige `[Language]` |
| C07 | `C07_ids_de_voz` | IDs de voz | par `<Subject N> (Sx)` sem conflito (mesmo subject→duas vozes ou mesma voz→dois subjects falham) |
| C08 | `C08_som_vs_musica_separados` | som vs música separados | `overall_soundscape:` e `non_diegetic_music:` presentes; base em ordem fora do REF2VA; música no soundscape com trilha `N/A` falha |
| C09 | `C09_rotulos_6_secoes` | rótulos consistentes nas 6 seções | REF2VA: as 6 seções (L46-47) presentes e em ordem |
| C10 | `C10_ingles_exceto_dialogo` | inglês (exceto diálogo/texto) | fora de `<d>...</d>` e de aspas, só ASCII (proxy para diacríticos) |
| C11 | `C11_bloco_unico_zero_linhas_vazias` | um bloco, zero linhas vazias | qualquer linha vazia/whitespace falha (WanGP/ComfyUI interpretam como outro vídeo, L21) |
| C12 | `C12_so_o_prompt_final` | só o prompt final | sem `#`, sem ```, sem metatexto (L21) |

Drift-gate: `tests/test_h3_cost_gate.py::TestExtracaoDos12Contratos` RELÊ o prompt-h3 e
quebra se a lista mudar — esta skill nunca divergir da fonte silenciosamente.

## Tabela de custo (evidenciada, prompt-h3/SKILL.md L63-65)

```
custo = duracao_s × US$0.13                       # L63-64: $0.13/s de vídeo final
      + max(0, refs_imagem − 5) × US$0.04         # L64-65: 5 imagens grátis, depois $0.04/imagem
      + 0 (áudio de input)                        # L65: grátis
      + ??? (clip de input: COBRADO, taxa NÃO documentada — L64)
```

Clip de input presente ⇒ o custo sai marcado **PISO** com `claim_sem_evidencia`
(nunca inventa taxa). Fórmula completa vai no `motivo` (ex.: `15*0.13+0.00=US$1.95`).

### A hipótese US$1.97 da newsletter (proposta 5)

A newsletter afirmou custo exato **US$1.97** para 15s com 3 refs. Nenhuma fórmula
documentada fecha esse número: 15×0.13 + max(0,3−5)×0.04 = **US$1.95** (3 refs de
imagem cabem nas 5 grátis); se as 3 refs custassem US$0.04, seria US$2.07. O delta
+US$0.02 não tem fonte. Decisão (evidência > fidelidade): o gate calcula e devolve
**US$1.95** e registra o 1.97 em `claims_sem_evidencia` como hipótese — o registro
leva a fórmula evidenciada e o delta sem fonte.

## Uso

```bash
python3 mecanica.py --prompt-file prompt.txt --modo REF2VA \
    --duracao-s 15 --refs-imagem 3 [--refs-clip 0] [--refs-audio 0]
# stdout: JSON único conforme schema.gbnf; exit 0=submit liberado, 1=rejeitado,
#         2=erro de uso, 3=saída violou a gramática (bug do gate — fail-closed)
```

Em Python: `import mecanica; mecanica.run(prompt, modo="REF2VA", duracao_s=15.0, refs_imagem=3)`.

## Decisão tipada (schema.gbnf — GBNF real, validado por mini-compilador embutido)

`{valido: bool, contratos_falhos: [string], custo_estimado_usd: number, claims_sem_evidencia: [string], motivo: string}`

`schema.gbnf` segue o dialeto GBNF do llama.cpp e é compilado/matcheado pelo
mini-compilador Thompson-NFA do próprio `mecanica.py` (stdlib pura) — os testes provam
que a gramática ACEITA as decisões reais do mecanismo e REJEITA JSON malformado
(bool como string, número como string, campo faltando, lixo no fim). O CLI revalida a
própria saída antes de imprimir: a saída do gate também é gateada.

## Testes (TDD — falsificáveis)

```bash
cd skills/h3-cost-gate && python3 -m unittest discover -s tests -v   # 28 testes
```

Cobrem: os 2 casos exatos da newsletter (linha vazia ⇒ rejeita nomeando C11;
15s/3refs ⇒ US$1.95 exato + 1.97 como hipótese), os 12 contratos em isolamento
(mutação única ⇒ falha única), custo além das 5 grátis (2.03), clip ⇒ PISO, drift-gate
da lista de contratos, casamento/rejeição do GBNF e CLI com stdout validado.
`gabarito.json` é funcional: os 4 casos canônicos são re-executados contra ele.
