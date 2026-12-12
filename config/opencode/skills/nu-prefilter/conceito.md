---
setor: skills/nu-prefilter
tipo: conceito
data: 2026-09-29
---

# Conceito — nu-prefilter

**Uma idéia**: entre "aceitar direto" e "acordar o juiz denso" existe um lugar
barato para olhar o result. Este hook É esse lugar: **<60ms alvo** para separar
lixo estrutural (a maioria dos defeitos de subagent) de resultado que merece
juiz denso.

**Por que determinístico antes de neural**: os defeitos que a casa mais sofre
(resposta vazia, exit mentiroso, path inventado, JSON quebrado) são
**matemática, não semântica** — custam 0.02–0.09ms e são categóricos
(confidence 1.0, sem chance de alucinação). O neural (JEV) entra DEPOIS, só
no resíduo semântico — e hoje não tem voz de aceite: medido, o edgejev não
distingue oco de substancial (0.927 vs 0.934). Enquanto não calibra, o
resíduo sobe para o juiz denso. **Fail-closed**: toda bifurcação sem evidência
termina em `suspeito`.

**Invariante central (R29 anti-lixo)**: nenhum resultado é aceito sem
evidência verificável — e o hook JAMAIS é a razão de algo ser aceito às cegas.
Offline, ilegível, sem exit, sem path: suspeito. Sempre.

**Papéis vizinhos** (catálogo primeiro, R8): jev-mesh é o cabo (:9198) e dono
do cliente canônico; jev-adapter é o HA (:9187); calibra-quarentena (#7) é o
gate de calibração que mantém o aceite semântico desligado até haver régua;
canary-golden vigia a malha que este hook consome. Este hook é apenas o
**consumidor pós-task** daquela infra — não duplica cliente, não duplica
template, não promove nada.
