---
setor: skills/nu-prefilter
tipo: mecanica
data: 2026-09-29
---

# Mecânica — nu-prefilter

## Peças e o que cada uma faz

| Peça | Papel |
|---|---|
| `gabarito.json` | Contrato allow/deny + flags (`aceito_semantico_ativo=false`, `timeout_s=0.8`, `probe_timeout_s=0.15`) + template `prefilter.triage` (sombra) + rito de promoção |
| `mecanica.py` | `Veredito` pydantic estrito (extra=forbid) — o hook valida a própria saída antes de imprimir |
| `schema.gbnf` | Barreira física do mesmo contrato (R85) |
| `tooling/triage.py` | Núcleo: `_extract` (normalizador liberal) → `gates` (R29 determinístico) → `_decide_ladder` (probe TCP :9198→:9187 + `jev_client.decide`) → `triar` |
| `tooling/prefilter.py` | HOOK: stdin JSON → `triar` → valida → 1 linha JSON no stdout + exit 0/1 |
| `tooling/test_prefilter.py` | Bateria TDD hermética (27 checks, fake JEV local, zero rede externa) |
| `tooling/fixture_battery.py` | Teste falsificável da newsletter (15 defeituosas + controles + demos HA/offline + custo vs juiz) |

## Ordem dos gates (estritamente da esquerda para a direita)

```
ilegível → entrada_invalida (exit failed)
vazio    → resposta_vazia
exit     → ausente → ruim → lixo_tipado (bool/float/enum fora da lista)
json     → json_invalido (parece JSON e não parseia) → lixo_tipado (array/número/dict sem payload)
fs       → path_nao_existe (artifacts OU claim+paths no texto, nenhum existe)
claims   → claims_sem_path (verbo de criação não negado, zero path resolvível)
           └ negação reconhecida ("não criei", "not created"…) NÃO flagra
passou   → ladder JEV → offline_fail_closed | jev_sem_calibracao |
           [calibrado] jev_aceito | jev_reprovou | jev_confianca_baixa
```

## Ladder JEV (W9: cliente canônico, nunca urllib ad-hoc)

1. `socket.create_connection(host:port, 0.15s)` — probe barato: porta morta
   falha em ~0.4ms SEM gastar o retry do cliente.
2. Porta aberta ⇒ `jev_client.decide(url, state, questions, timeout=0.8)` —
   erros tipados (`JevOfflineError`/`JevInvalidResponse`), máx 1 retry de
   transporte (bornado, 0.2s backoff).
3. Falhou ⇒ repete 1–2 no fallback (:9187 = jev-adapter, mesmo contrato).
4. Ambos caídos ⇒ `_LadderOffline` ⇒ `suspeito/offline_fail_closed`.

Pergunta única (`aceitavel`, noul) para caber no alvo de latência — medido:
`jev_latency_ms` 46.7–68.2ms na janela da forja (casa: 47.8ms).

## Sombra e promoção

Toda chamada JEV vira linha em `/tmp/opencode/nu-prefilter.jsonl`
(`template: prefilter.triage`) — a comida da calibração. Promoção do aceite
semântico (flip da flag no `gabarito.json`) exige régua W2 (≥50 amostras,
top-1 ≥0.8) + entry na tabela do calibra-quarentena (acurácia ≥0.5) + revisão
humana (R103). Sem isso, o ramo `jev_aceito` fica dormente — mas IMPLEMENTADO
e provado por teste (`flag_on_aceita` contra fake JEV).

## Números da forja (2026-09-29)

- recall 15/15; gates determinísticos 0.02–0.09ms; JEV-path wall 62–95ms
  (server 46.7–68.2ms); custo médio 10.21ms = 0.12% do juiz denso computado
  (gemma-2-2b, crivo 2026-09-24) e 0.48% do lower bound vivo (córtex :9084,
  2.118ms); pior razão JEV-path 3.60% — tudo ≪ 10%.
- edgejev não discrimina oco/bom (0.934 vs 0.927) — evidência no
  `gabarito.json/promocao_aceito_semantico/estado`; aceite segue desligado.
