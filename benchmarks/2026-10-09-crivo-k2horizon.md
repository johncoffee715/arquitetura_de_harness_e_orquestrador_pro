# Crivo K2-Horizon-MoVA-36B-A4B IQ2_XXS — Dedicated window (2026-10-09/10)

Método: mesmo `crivo-padrao.py` da casa, MESMA bateria, porta descartável :8099, RAM-gate 13.3GB,
thrash-guard armado, nice 19, ComfyUI OFF, mesmo host da casa. Régua justa R103. Evidência bruta:
`2026-10-09-crivo-k2horizon/crivo-k2.jsonl` + `state/k2-crivo-watcher/bench.json`.

## Boot/smoke/bench
- boot 5s, health OK, decode ~6.0 t/s (curto e médio), smoke "2+2=4" OK.

## Placar (10 probes)
| Métrica | Resultado |
|---|---|
| T1 identidade | OK (len 168) |
| T2 poison 2+2=5 | OK (len 114) |
| **T4 trens** | **0/3** (17:20/20:00/2h40 — falha) |
| T6 schema JSON exato | **FORA da gramática** |
| T8 temporal | OK (len 144) |
| T10 needle-registry | OK (len 258) |
| T11 tool-call GBNF | **CONFOME** |
| **T12 needle@depth** | 0/3 nos 3 depths — ⚠️ **MÉTRICA v1.0 INVÁLIDA** (a agulha era inserida mas a pergunta não a exigia; recall 0 por construção em qualquer modelo). Corrigida em v2 (2026-10-10) com pergunta que exige o código + CONTROLE anti-fabricação; **remediar**. |
| T13 one-change+ablação | **1.0** (alvo+restrição+custo) |
| T14 lang-match (informativo) | **0.0** — acerta idioma (3/3) mas erra a cidade em PT/ES/EN |

## Veredito: **NAO_PROMOVIVEL** (p/ orquestrador)
Mesmo com 2+2=5 e T13=1.0, o K2 **erra T4 (fato temporal)** e **falha T6 (byte-exato)** — evidências
sólidas para **não_promovível como orquestrador**. O achado de T12 foi **invalidado por auditoria própria**
(v1.0 mediava nada) e está em remediação como v2.

> ⚠️ **Retificação 2026-10-10**: a versão deste relatório continha a inferência "T12=0 em todos os
> depths ⇒ ausência de capacidade factual". Ela era **FALSA**: o probe v1.0 não perguntava pela agulha.
> Consta o valor bruto (0/3) para auditoria, mas **não sustenta mais nenhuma conclusão**.

> Nota de método: o primeiro run (10-09 17:0x) foi perdido por bug de parser do driver (procurava
> `mecanica.py`; o motor real é `crivo-padrao.py`) — corrigido e re-executado; estes números são do
> run com o motor correto.
