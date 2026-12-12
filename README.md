# arquitetura_de_harness_e_orquestrador_pro

Setup público e **sanitizado** de um harness/orquestrador local de agentes LLM (multi-model,
CPU/GPU consumer): skills, agentes, comandos, hooks, plugins, pipeline, watchdogs e o motor
do harness (roteamento, cognição, self-healing, A2A).

## O que há aqui

```
config/opencode/   # configuração do agente: skills/, agent/, commands/, hooks/, plugins/,
                   # plugin/, pipeline/, tests/, tools/, reference/, containers/, harness/,
                   # sketches/, scripts/ + AGENTS.md, manifest_llm.json, llm-inventory.json
harness/           # motor: roteamento, gramáticas GBNF, watchdog, self-healing, A2A,
                   # métricas, policies, registro de modelos
docs/              # notas de projeto
benchmarks/        # scripts e relatórios de benchmark (sem dados crus *.jsonl)
watchdog.gbnf, audio-watchdog.sh, disk-watchdog.{json,md,py,service}   # watchdogs
opencode.example.jsonc  # (em config/opencode/) config de exemplo SEM credenciais
```

## Como usar

1. Copie `config/opencode/opencode.example.jsonc` para `opencode.jsonc`.
2. Cada provider tem `"apiKey": "${PROVIDER_API_KEY}"` — preencha via variável de ambiente
   (ou use o mecanismo de env do seu harness). **Nunca** versione `opencode.jsonc` real.
3. Ajuste os placeholders `{{WORKSPACE}}` e `{{HOME}}` aos seus caminhos locais.
4. O motor `harness/` é Python puro; consulte `harness/README.md` e `harness/PORTABLE_BOOTSTRAP.sh`.

## O que NÃO está neste repositório

- Credenciais: `auth.json`, `.env`, `*.pem`, `*.key`, `opencode.jsonc` real, `cli.json`, `service.json`
- Estado/telemetria: `state/`, `logs/`, `node_modules/`
- Vault de conhecimento pessoal, modelos de pesos (`*.gguf`), runtimes de inferência
- Dados de benchmark crus (`*.jsonl`), diários/sessões pessoais e binários grandes

Os caminhos privados foram substituídos por `{{WORKSPACE}}` (raiz de trabalho) e `{{HOME}}`.

## Licença

Sem licença declarada — uso sob sua própria responsabilidade.
