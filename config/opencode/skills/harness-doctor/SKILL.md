---
name: harness-doctor
description: "Doctor de pre-voo unificado do harness (FORJA R2, ranking 2026-09-30 #2)."
version: 1.0.0
date: 2026-09-30
origin: "FORJA R2 — decisoes/2026-09-30-forja-ranking-do-dia.md L30; fontes gm-NWoJdKNGJ3Y D3+C1 (doctor de instalacao), gm-LbP1OUCOTZQ D5 (preflight fail-closed), doc-minimax-h3 D2 (piso 0.30.0)"
category: guardrail
mode: skill
tags: [guardrail, preflight, quarteto-r91, r28, r29, r2, r91, r102, audit]
metadata:
  quarteto: R85 (SKILL.md + mecanica.py + gabarito.json + schema.gbnf)
  depends_on: skills/h3-cost-gate (compilador GBNF, IMPORT), skills/comfy-truth (versao ComfyUI, IMPORT)
---

# harness-doctor — pre-voo unificado

Fecha o GAP do ranking R2 (2026-09-30): tres auditores parciais, nenhum doctor unico.
O padrao vem do OMO validado por terceiro (NWoJdKNGJ3Y D3: "uma analise para ver se esta
tudo certo... ajuda a desvendar quem ainda esta errado") e da doutrina preflight do
Spec Kit (LbP1OUCOTZQ D5: dependencia dura quebrada NO MEIO custa a sessao inteira —
verificar ANTES custa segundos).

## O que audita (1 comando, <60s, read-only)

| Check | Classe | Evidencia |
|---|---|---|
| Quarteto R91 por skill (SKILL.md + gabarito.json + mecanica.py + schema.gbnf) | **fail-closed** | SKILL_GUIDELINES sec.1-2: "quarteto completo ou nao ignita" |
| Frontmatter minimo (`name:` + `description:`) | **fail-closed** | SKILL_GUIDELINES sec.3: sem name/description = invisivel ao catalogo |
| gabarito.json parseavel (json.loads) | **fail-closed** | gate R28 checklist item 3-4 |
| schema.gbnf compilavel (compilador IMPORTADO de h3-cost-gate, R2) | **fail-closed** | gate R28 checklist item 5 |
| Paths canonicos (R102 raiz, skills, R52 inventario, R101 regras, R108 aprendizados) | **fail-closed** | pre-requisito duro (LbP1 D5) |
| Portas vivas (15 portas documentadas, TCP connect c/ timeout) | **fail-open** | observacao — porta morta NUNCA aborta |
| Versao ComfyUI (comfy-truth IMPORTADO, :8189 canonico) + piso H3 0.30.0 | **fail-open** | gate DOCUMENTADO (doc-minimax-h3 D2); unreachable/sem-semver = alerta |

Honestidade do veredito: gbnf com recursao e VALIDA em llama.cpp mas fora do subset do
compilador da casa — sai como `gbnf_nao_verificavel_recursao ... NAO_VERIFICADO =>
fail-closed` (nunca passa cego o que o unico verificador local nao consegue provar).

## Uso

```bash
python3 mecanica.py                                # scan canonico completo (skills reais)
python3 mecanica.py --skills-dir /tmp/fixture/skills   # fixture (testes NUNCA tocam skills reais)
python3 mecanica.py --sem-portas --sem-comfyui      # so o scan estrutural (mais rapido)
# stdout: 1 JSON conforme schema.gbnf; exit 0=PASS/PASS_COM_ALERTAS, 1=FAIL (aborta),
#         2=erro de uso, 3=saida violou a gramatica (bug do doctor - fail-closed)
```

Em Python: `import mecanica; mecanica.run(skills_dir=..., portas=[(9088, "proposer")])`.

## Teste EXATO do contrato (falsificavel)

1. Copiar 1 skill real p/ fixture em /tmp e REMOVER 1 schema.gbnf => veredito FAIL,
   `por_skill` nomeia a peca em `falta`, `motivo` cita R91/quarteto, **exit 1**.
2. Fixture integro => **PASS em <60s** (exit 0).
3. Porta morta => alerta de observacao, veredito PASS_COM_ALERTAS, **exit 0** —
   fail-open para observacao, fail-closed para quarteto.

```bash
cd skills/harness-doctor && python3 -m unittest discover -s tests -v   # 26 testes
```

Alem dos 3 casos exatos: mutacao unica por peca do quarteto (falta[] nomeia a peca),
frontmatter/gabarito/gbnf quebrados, porta viva (listener real), comfyui unreachable =
alerta, semver vs piso 0.30.0 (0.37.0 ok / 0.29.1 falha / hash => None honesto), paths
ausentes = FAIL, self-check do envelope nos 3 vereditos + rejeicao de JSON malformado,
CLI via subprocess (stdout valido + exit codes) e o scan REAL <60s (integracao).

## Registro (snippet de ignicao)

```yaml
name: harness-doctor
version: 1.0.0
category: guardrail
quarteto: R85 (SKILL.md + mecanica.py + gabarito.json + schema.gbnf)
depends_on: skills/h3-cost-gate (compilador GBNF, IMPORT), skills/comfy-truth (versao, IMPORT)
```

`gabarito.json` e funcional: os 3 casos canonicos sao re-executados contra ele
(TesteGabaritoCasosCanonicos) e as 15 portas + piso 0.30.0 + paths canonicos carregam
FONTE por linha (features-inventory, decision-log.jsonl, SKILL.md das skills donas) —
drift-gate no padrao da casa.
